"""A skill goes to the one role card that holds it; a gate to its decider; an action to its owner."""

import pytest

from src.engine.workflows.step_rules import StepRefusedError, assign_node, role_for_skill
from src.models.step_models import StepHandlerType
from tests.unit.engine.workflows.step_support import ROLE_SKILLS, workflow

pytestmark = pytest.mark.req("REQ-21")


def test_a_skill_starts_by_itself_for_the_role_whose_card_holds_it() -> None:
    step = assign_node(workflow(), "write-prd", ROLE_SKILLS)

    assert (step.handler, step.holder, step.starts_automatically) == (
        StepHandlerType.ROLE_AGENT,
        "product-manager",
        True,
    )


def test_a_gate_waits_for_its_decider_and_an_external_action_for_its_owner() -> None:
    gate = assign_node(workflow(), "prd", ROLE_SKILLS)
    action = assign_node(workflow(), "pr-action", ROLE_SKILLS)
    stop = assign_node(workflow(), "stop", ROLE_SKILLS)

    assert (gate.handler, gate.holder, gate.starts_automatically) == (
        StepHandlerType.GATE_DECIDER,
        "intent-decider",
        False,
    )
    assert (action.handler, action.holder, action.starts_automatically) == (
        StepHandlerType.ACTION_OWNER,
        "product",
        False,
    )
    assert (stop.handler, stop.holder) == (StepHandlerType.NONE, None)


def test_a_skill_no_role_holds_is_refused() -> None:
    with pytest.raises(StepRefusedError, match="no role card holds the skill write-outline"):
        role_for_skill("write-outline", {"tech-lead": ("write-spec",)})


def test_a_skill_two_roles_hold_is_refused_naming_both() -> None:
    with pytest.raises(
        StepRefusedError, match="more than one role holds the skill write-spec: a, b"
    ):
        role_for_skill("write-spec", {"a": ("write-spec",), "b": ("write-spec",)})


def test_a_node_outside_the_workflow_is_not_assigned() -> None:
    with pytest.raises(StepRefusedError, match="not a node"):
        assign_node(workflow(), "deploy", ROLE_SKILLS)
