"""When the walk cannot go on by itself, a person (or the delivery coordinator, within its
authority) is offered only actions Mandate can carry out, with the recommendation verbatim; the
person floor is never the coordinator's."""

from pathlib import Path

import pytest

from src.engine.lane.escalation_rules import (
    EscalationActionType,
    escalation_choice,
    escalation_options,
    escalation_prompt,
    own_words_option,
)
from src.engine.lane.lane_rules import LaneRefusedError
from src.engine.lane.policy_rules import coordinator_may_decide, parse_delivery_authority
from src.engine.lane.turn_rules import TeammateAnswer
from src.models.policy_models import AnswerSourceType, EscalationRouteType

_POLICY = Path(__file__).resolve().parents[4] / "policy" / "delivery-authority.yaml"


def test_the_options_are_run_again_the_latest_earlier_steps_and_cancel() -> None:
    options = escalation_options("step-c", ["step-a", "step-b", "step-c"])
    assert [o.id for o in options] == ["rerun", "back-step-b", "back-step-a", "cancel"]
    assert own_words_option("step-c").id == "other"


def test_only_the_two_latest_earlier_steps_are_offered() -> None:
    ids = [o.id for o in escalation_options("e", ["a", "b", "c", "d", "e"])]
    assert ids == ["rerun", "back-d", "back-c", "cancel"]


def test_a_choice_is_read_only_from_what_was_offered() -> None:
    offered = {o.id: o for o in escalation_options("b", ["a", "b"])}
    back = escalation_choice(["back-a"], None, offered)
    assert back is not None and back.action is EscalationActionType.BACK and back.node == "a"
    words = escalation_choice(["other"], "  measure what users find  ", offered)
    assert words is not None and words.action is EscalationActionType.DECIDE
    assert words.words == "measure what users find"
    assert escalation_choice(["other"], "   ", offered) is None
    assert escalation_choice(["back-z"], None, offered) is None


def test_the_card_carries_the_recommendation_verbatim() -> None:
    answer = TeammateAnswer(
        option="rerun", why="the session crashed; 9 answers are committed",
        why_not={"cancel": "the work so far is sound"},
    )  # fmt: skip
    text = escalation_prompt(
        "INIT-X-001", "b", "the runner crashed 3 times", ["a -> b (pass)"],
        escalation_options("b", ["a", "b"]), answer, "the delivery-coordinator (coordinator)",
    )  # fmt: skip
    assert "Recommended by the delivery-coordinator (coordinator): rerun." in text
    assert "Why: the session crashed; 9 answers are committed" in text
    assert "cancel: the work so far is sound" in text


def test_the_coordinator_decides_only_within_its_authority() -> None:
    policy = parse_delivery_authority(_POLICY.read_text("utf-8"))
    assert coordinator_may_decide(policy, "rerun", False, 0)
    assert coordinator_may_decide(policy, "back-write-prd", False, 0)
    assert not coordinator_may_decide(policy, "cancel", False, 0)  # the person floor
    assert not coordinator_may_decide(policy, "other", False, 0)  # recommends only
    assert not coordinator_may_decide(policy, "rerun", True, 0)  # marked a person's decision
    limit = policy.coordinator.max_calls_per_item
    assert not coordinator_may_decide(policy, "rerun", False, limit)


def test_a_policy_that_lets_the_coordinator_cross_the_person_floor_is_refused() -> None:
    text = _POLICY.read_text("utf-8").replace("decides: [rerun, back]", "decides: [rerun, cancel]")
    with pytest.raises(LaneRefusedError, match="person floor: cancel"):
        parse_delivery_authority(text)


def test_the_policy_answers_with_the_skill_and_reruns_a_failure_before_a_person() -> None:
    policy = parse_delivery_authority(_POLICY.read_text("utf-8"))
    assert policy.questions.answer_with is AnswerSourceType.SKILL_RECOMMENDATION
    assert policy.escalation.on_failure is EscalationRouteType.RERUN
    assert policy.escalation.on_round_limit is EscalationRouteType.PERSON
