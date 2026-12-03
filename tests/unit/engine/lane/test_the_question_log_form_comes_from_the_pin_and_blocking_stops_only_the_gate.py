"""run-readiness is told the exact storage form of questions.md, built from the pin; a revise or an
answer round goes ahead with blocking questions open, and only a sign or promote waits for them."""

from pathlib import Path

import pytest
import yaml

from src.engine.gates.readiness_rules import read_questions
from src.engine.lane.decision_rules import RefusalType, call_refusal, offered_options
from src.business_services.lane.step_service import instructions_for
from src.engine.lane.lane_rules import (
    CARD_ANSWER_PROBLEM,
    NO_ASKING_RULE,
    LaneRefusedError,
    card_sourced_answers,
    question_record_guide,
)
from src.engine.workflows.contract_rules import parse_contract
from src.models.lane_models import DecisionPointType, ReadinessFacts

pytestmark = pytest.mark.req("REQ-23")

_CONTRACT = parse_contract(
    (Path(__file__).parents[3] / "fixtures" / "lane" / "delivery-contract.yaml").read_text()
)
_PATH = "docs/readiness/ab-12/questions.md"


def _fenced(guide: str) -> str:
    return guide.split("```yaml\n", 1)[1].split("```", 1)[0]


def test_the_guide_lists_the_pins_nine_fields_in_one_fenced_yaml_block() -> None:
    guide = question_record_guide(_CONTRACT, _PATH)
    assert _CONTRACT.records.question is not None
    fields = _CONTRACT.records.question.fields
    assert len(fields) == 9 and _PATH in guide
    assert ", ".join(fields) in guide
    assert "Mandate reads ONLY fenced yaml blocks" in guide
    assert "Prose and display tables may sit outside the fences" in guide
    template = yaml.safe_load(_fenced(guide).replace("<", "'<").replace(">", ">'"))
    assert tuple(template) == tuple(fields)
    assert tuple(template["options"][0]) == ("id", "text", "pros", "cons")


def test_the_guide_has_the_agent_answer_every_question_itself_or_finish_needs_input() -> None:
    guide = question_record_guide(_CONTRACT, _PATH)
    assert (
        "Answer every question yourself, as the skill's same-persona answers: choose an option, "
        "give the reason, the source (agent) and your confidence" in guide
    )
    assert (
        "leave its `answer` empty with `blocks: true` and finish with outcome `needs-input`"
        in guide
    )
    assert "Mandate's policy then decides" in guide and "you never ask a person yourself" in guide
    assert "question card" not in guide


def test_a_filled_template_is_a_record_the_reader_accepts() -> None:
    record = (
        "question: Who owns it?\nscenario: s\nexample: e\nrecommendation: A\n"
        "options:\n  - {id: A, text: t, pros: p, cons: c}\nraiser: challenger\n"
        "blocks: true\nanswer: A, as KD said\nround: 1\n"
    )
    display = "| question | scenario |\n| Who owns it? | s |\n"
    read = read_questions(f"{display}\n```yaml\n{record}```\n")
    assert not isinstance(read, str) and read[0].answer == "A, as KD said"


def test_a_display_table_alone_is_refused_with_a_reason_the_agent_can_act_on() -> None:
    table = "| question | answer |\n| --- | --- |\n| Who owns it? | A |\n"
    assert isinstance(read_questions(table), str)
    assert isinstance(read_questions(""), str)


def test_a_pin_without_records_question_is_refused() -> None:
    bare = _CONTRACT.model_copy(
        update={"records": _CONTRACT.records.model_copy(update={"question": None})}
    )
    with pytest.raises(LaneRefusedError):
        question_record_guide(bare, _PATH)


def _facts(**changes: object) -> ReadinessFacts:
    base = {
        "promoted_prd_present": False, "unanswered_blocking": 2, "prd_candidates": (1,),
        "rounds_used": 1, "max_rounds": 3, "visits": 3, "visit_cap": 36,
    }  # fmt: skip
    return ReadinessFacts.model_validate({**base, **changes})


def test_findings_with_blocking_questions_open_goes_to_revise_and_is_not_refused() -> None:
    facts = _facts()
    options = offered_options(
        DecisionPointType.ROUTE_OUTCOME, facts, 4, readiness_outcome="findings"
    )
    assert {o.option_id for o in options} == {"revise", "escalate"}
    assert call_refusal(DecisionPointType.ROUTE_OUTCOME, "revise", facts, options) is None


def test_needs_input_goes_back_to_readiness_with_blocking_open() -> None:
    facts = _facts()
    options = offered_options(
        DecisionPointType.ROUTE_OUTCOME, facts, 4, readiness_outcome="needs-input"
    )
    assert call_refusal(DecisionPointType.ROUTE_OUTCOME, "answer", facts, options) is None


def test_a_sign_or_a_promote_still_waits_for_the_blocking_questions() -> None:
    # The options were offered when nothing blocked; the call then arrives with a blocker open.
    clear = _facts(unanswered_blocking=0, promoted_prd_present=True, prd_candidates=(1, 2),
                   red_team_done=True)  # fmt: skip
    blocked = clear.model_copy(update={"unanswered_blocking": 2})
    sign = offered_options(DecisionPointType.SIGN_GATE, clear, 4)
    assert call_refusal(DecisionPointType.SIGN_GATE, "sign", blocked, sign) is (
        RefusalType.UNANSWERED_BLOCKING
    )
    route = offered_options(DecisionPointType.ROUTE_OUTCOME, clear, 4, readiness_passed=True)
    assert call_refusal(DecisionPointType.ROUTE_OUTCOME, "promote n=2", blocked, route) is (
        RefusalType.UNANSWERED_BLOCKING
    )


def test_every_step_says_never_to_ask_a_person_directly() -> None:
    for skill in ("write-outline", "write-prd", "run-readiness"):
        text = instructions_for(skill, "ab-12", "lane/ab-12", "meta", None, [], ["x.md"], None)
        assert (
            "Do not ask a person anything directly. Never use question cards or request_human_input."
            in text
        )
    assert NO_ASKING_RULE.startswith("Do not ask a person anything directly.")


def test_an_answer_that_cites_a_card_or_interaction_is_caught_and_the_message_is_fixable() -> None:
    cards = [
        "B. source: question card answered by KD",
        "A (interaction 12 from the person)",
        "see request_human_input result",
        "Interaction Card says C",
    ]
    assert card_sourced_answers(cards) == 4
    clean = [
        "B: it keeps one contract. source: agent, confidence: high", "", "A",
        "A: pay by credit card; the user interaction model stays",
    ]  # fmt: skip
    assert card_sourced_answers(clean) == 0
    assert "answer it yourself" in CARD_ANSWER_PROBLEM
    assert "Mandate escalates through its own policy" in CARD_ANSWER_PROBLEM
