"""Whatever outcome is asked for, a move lands exactly where the node says or is refused."""

import pytest
from hypothesis import event, given

from tests.unit.engine.workflows.step_support import (
    assert_every_move_lands_on_the_nodes_own_outcome_or_is_refused,
    moves,
    workflow,
)

pytestmark = pytest.mark.req("REQ-23")

_WORKFLOW = workflow()


@given(move=moves(_WORKFLOW))
def test_a_transition_lands_on_the_nodes_own_outcome_or_is_refused(move: tuple[str, str]) -> None:
    accepted = assert_every_move_lands_on_the_nodes_own_outcome_or_is_refused(_WORKFLOW, *move)
    event(f"accepted={accepted}")


def test_the_property_exercises_both_the_accepted_and_the_refused_move() -> None:
    accepted = [
        assert_every_move_lands_on_the_nodes_own_outcome_or_is_refused(_WORKFLOW, node, outcome)
        for node, node_def in _WORKFLOW.nodes.items()
        for outcome in [*node_def.outcomes, "no-such-outcome"]
    ]

    assert True in accepted
    assert False in accepted
