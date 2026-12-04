"""Every pinned skill is user-invocable only, so an agent that calls it with the Skill tool is
refused. The step and decision issues tell the agent to read the SKILL.md and follow it."""

import pytest

from src.business_services.lane.decision_service import answer_rules
from src.business_services.lane.step_service import instructions_for
from src.models.lane_models import DecisionPointType

pytestmark = pytest.mark.req("REQ-23")


def _step(skill: str = "write-prd") -> str:
    return instructions_for(
        skill, "ab-12", "lane/ab-12", "meta", "draft n=1", ["docs/outline/ab-12.md"],
        ["docs/prd/ab-12/1.md"], None,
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
    # The inputs, the mode and the handoff path instructions stay.
    assert "Mode: draft n=1" in text and "docs/outline/ab-12.md" in text
    assert "document key `handoff`" in text and "set this issue to done" in text


def test_a_decision_that_is_only_a_call_says_to_answer_with_the_json_and_run_no_skill() -> None:
    for point in (DecisionPointType.OUTLINE_GATE, DecisionPointType.AUTHORISE_ACTION):
        assert answer_rules(point) == "Answer only with the JSON below; run no skill."
    for point in (DecisionPointType.START_STEP, DecisionPointType.ROUTE_OUTCOME):
        assert answer_rules(point).endswith("Answer only with the JSON below; run no skill.")


def test_the_prd_gate_says_mandate_computes_the_attestation_and_the_skill_is_only_read() -> None:
    text = answer_rules(DecisionPointType.SIGN_GATE)
    assert "Mandate computes the attestation from your call" in text
    assert "judge by the rules of sign-gate's SKILL.md" in text
    assert "do not run it or write digests" in text


def test_a_start_or_route_call_decides_only_whether_the_step_may_start() -> None:
    for point in (DecisionPointType.START_STEP, DecisionPointType.ROUTE_OUTCOME):
        text = answer_rules(point)
        assert "deciding only whether this step may START (or which allowed route to take)" in text
        assert "The step itself judges quality." in text
        assert "Proceed unless a person must decide something before the step can begin." in text
        assert "apply only at the prd gate" in text
    # The gate's own call stays strict and does not carry the start rule.
    assert "may START" not in answer_rules(DecisionPointType.SIGN_GATE)
    assert "may START" not in answer_rules(DecisionPointType.AUTHORISE_ACTION)


def test_the_start_rule_says_open_points_in_artifacts_are_never_a_reason_to_escalate() -> None:
    for point in (DecisionPointType.START_STEP, DecisionPointType.ROUTE_OUTCOME):
        text = answer_rules(point)
        assert (
            "Open questions or assumptions inside the artifacts are handled later in the lane "
            "(run-readiness grills them). They are never a reason to escalate a start." in text
        )
        assert "Escalate a start only if the step cannot begin at all without a person" in text
        assert "(for example a missing brief)" in text


def test_builder_steps_never_defer_to_a_person_in_the_artifact_and_others_do_not_carry_it() -> None:
    rule = (
        "Never write 'ask a person' or defer a decision to a person in the artifact. Record each "
        "unresolved point as an assumption with your recommended choice and confidence, or as an "
        "open question for run-readiness to grill. Mandate's policy decides when a person is needed."
    )
    assert rule in _step("write-outline") and rule in _step("write-prd")
    assert rule not in _step("run-readiness")
