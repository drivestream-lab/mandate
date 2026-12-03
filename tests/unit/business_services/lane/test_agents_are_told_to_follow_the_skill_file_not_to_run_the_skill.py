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
    for point in (
        DecisionPointType.START_STEP,
        DecisionPointType.ROUTE_OUTCOME,
        DecisionPointType.OUTLINE_GATE,
        DecisionPointType.AUTHORISE_ACTION,
    ):
        assert answer_rules(point) == "Answer only with the JSON below; run no skill."


def test_the_prd_gate_says_mandate_computes_the_attestation_and_the_skill_is_only_read() -> None:
    text = answer_rules(DecisionPointType.SIGN_GATE)
    assert "Mandate computes the attestation from your call" in text
    assert "judge by the rules of sign-gate's SKILL.md" in text
    assert "do not run it or write digests" in text
