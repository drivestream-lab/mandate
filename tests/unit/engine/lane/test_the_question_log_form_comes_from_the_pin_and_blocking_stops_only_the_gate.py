"""The question record the gate reads accepts the pin's record and refuses a display table alone;
every step says to ask an owner with a card a teammate can answer, and an answer citing a card is
caught."""

from pathlib import Path

import pytest

from src.engine.gates.readiness_rules import read_questions
from src.business_services.lane.step_service import instructions_for
from src.engine.lane.lane_rules import (
    CARD_ANSWER_PROBLEM,
    card_sourced_answers,
)
from src.engine.workflows.contract_rules import parse_contract

pytestmark = pytest.mark.req("REQ-23")

_CONTRACT = parse_contract(
    (Path(__file__).parents[3] / "fixtures" / "lane-rc7" / "delivery-contract.yaml").read_text()
)
_PATH = "docs/readiness/ab-12/questions.md"


def test_a_filled_template_is_a_record_the_reader_accepts() -> None:
    record = (
        "question: Who owns it?\nscenario: s\nexample: e\nrecommendation: A\n"
        "options:\n  - {id: A, text: t, pros: p, cons: c}\nraiser: challenger\n"
        "blocks: true\nanswer: A, as KD said\nround: 1\n"
    )
    read = read_questions(f"# Questions\n\n```yaml\n{record}```\n")
    assert not isinstance(read, str) and read[0].answer == "A, as KD said"
    # A display table beside the record would not be read, so the record is refused (fail closed).
    display = "| question | scenario |\n| Who owns it? | s |\n"
    assert isinstance(read_questions(f"{display}\n```yaml\n{record}```\n"), str)


def test_a_display_table_alone_is_refused_with_a_reason_the_agent_can_act_on() -> None:
    table = "| question | answer |\n| --- | --- |\n| Who owns it? | A |\n"
    assert isinstance(read_questions(table), str)
    assert isinstance(read_questions(""), str)


def test_the_step_text_carries_facts_and_no_standing_rules() -> None:
    for skill in ("write-outline", "write-prd", "run-readiness"):
        text = instructions_for(skill, "ab-12", "lane/ab-12", "meta", [], ["x.md"], None, "/d")
        assert "QUESTIONS FOR AN OWNER" not in text and "YOU ARE THE OWNER" not in text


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
