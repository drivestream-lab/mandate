"""Every pinned skill is user-invocable only, so an agent that calls it with the Skill tool is
refused. The step and decision issues tell the agent to read the SKILL.md and follow it."""

import pytest

from src.business_services.lane.decision_service import answer_rules
from src.business_services.lane.step_service import instructions_for
from src.models.lane_models import DecisionPointType

pytestmark = pytest.mark.req("REQ-23")


def _step(skill: str = "write-prd", author: bool = True) -> str:
    return instructions_for(
        skill, "ab-12", "lane/ab-12", "meta", ["docs/outline/ab-12.md"],
        ["docs/prd/ab-12/1.md"], None, author=author,
    )  # fmt: skip


def test_a_step_starts_with_the_slash_invocation_and_falls_back_to_the_skill_file() -> None:
    text = _step()
    first = text.splitlines()[0]
    assert first == "/write-prd ab-12"  # what a person would type, on its own first line
    assert "HOW TO DO THIS: do not call the skill with the Skill tool" in text
    assert "follow it step by step, exactly" in text
    assert "prayog-skills/skills/write-prd/SKILL.md" in text
    assert "skills/write-prd--<hash>/SKILL.md" in text
    assert "Run the skill" not in text and "run the skill" not in text
    # The inputs and the handoff path instructions stay; the skill picks its own mode.
    assert "Mode:" not in text and "docs/outline/ab-12.md" in text
    assert "document key `handoff`" in text and "set this issue to done" in text


def test_a_decision_that_is_only_a_call_says_to_answer_with_the_json_and_run_no_skill() -> None:
    for point in (DecisionPointType.GATE, DecisionPointType.AUTHORISE_ACTION):
        assert answer_rules(point) == "Answer only with the JSON below; run no skill."
    assert answer_rules(DecisionPointType.START_STEP).endswith(
        "Answer only with the JSON below; run no skill."
    )


def test_the_prd_gate_says_mandate_computes_the_attestation_and_the_skill_is_only_read() -> None:
    text = answer_rules(DecisionPointType.MERGE_GATE)
    assert "Mandate computes the attestation from your call" in text
    assert "judge by the rules of the gate's skill (its SKILL.md)" in text
    assert "do not run it or write digests" in text


def test_a_start_or_route_call_decides_only_whether_the_step_may_start() -> None:
    text = answer_rules(DecisionPointType.START_STEP)
    assert "deciding only whether this step may START" in text
    assert "The step itself judges quality, and the gates judge what the lane produced." in text
    # The gate's own call stays strict and does not carry the start rule.
    assert "may START" not in answer_rules(DecisionPointType.MERGE_GATE)
    assert "may START" not in answer_rules(DecisionPointType.AUTHORISE_ACTION)


def test_the_start_rule_says_open_points_in_artifacts_are_never_a_reason_to_escalate() -> None:
    text = answer_rules(DecisionPointType.START_STEP)
    assert (
        "Open questions or assumptions inside the artifacts are handled later in the lane; they "
        "are never a reason to escalate a start." in text
    )
    assert "Escalate a start only if the step cannot begin at all without a person" in text
    assert "(for example a missing brief)" in text


def test_authors_and_judges_ask_an_owner_the_same_way_and_never_record_a_default() -> None:
    for text in (_step("write-outline"), _step("write-prd"), _step("run-readiness", author=False)):
        assert "QUESTIONS FOR AN OWNER" in text
        assert "Never answer your own question or write a default in its place" in text
        assert "Record each unresolved point as an assumption" not in text


def test_the_agents_are_told_they_own_the_lanes_decisions_and_never_defer_to_a_person() -> None:
    from src.business_services.lane.step_service import instructions_for as step

    text = step(
        "write-prd", "ab-12", "lane/ab-12", "meta", [], ["x.md"], None, owners=("product-manager",)
    )
    assert "you and your teammates are the product-managers of this programme" in text
    assert "Never defer to a separate 'product-manager person'" in text
