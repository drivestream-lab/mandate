"""Whatever outcome is asked for, a move either lands on a node of the workflow or is refused."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from src.engine.workflows.step_rules import StepRefusedError, next_node
from tests.unit.engine.workflows.step_support import workflow

pytestmark = pytest.mark.req("REQ-23")

_WORKFLOW = workflow()


@given(node=st.sampled_from([*_WORKFLOW.nodes, "elsewhere"]), outcome=st.text(max_size=12))
def test_a_transition_lands_on_a_node_or_is_refused(node: str, outcome: str) -> None:
    try:
        target = next_node(_WORKFLOW, node, outcome)
    except StepRefusedError:
        return
    assert target in _WORKFLOW.nodes
    assert _WORKFLOW.nodes[node].outcomes[outcome] == target
