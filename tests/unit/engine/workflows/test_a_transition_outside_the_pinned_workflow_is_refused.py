"""A work item moves only along an outcome of its current node; every other move is refused."""

import pytest

from src.engine.workflows.step_rules import StepRefusedError, first_node, next_node
from tests.unit.engine.workflows.step_support import workflow

pytestmark = pytest.mark.req("REQ-23")


def test_an_entrypoint_starts_at_its_node_and_an_unknown_one_is_refused() -> None:
    assert first_node(workflow(), "meta-pm") == "write-outline"
    with pytest.raises(StepRefusedError, match="no entrypoint development"):
        first_node(workflow(), "development")


def test_an_outcome_leads_to_the_node_the_workflow_names() -> None:
    assert next_node(workflow(), "write-outline", "pass") == "prd"
    assert next_node(workflow(), "write-prd", "findings") == "write-prd"


def test_an_outcome_the_node_does_not_define_is_refused_naming_the_ones_it_does() -> None:
    with pytest.raises(StepRefusedError, match="no outcome skipped; its outcomes are failed, pass"):
        next_node(workflow(), "write-outline", "skipped")


def test_a_node_outside_the_workflow_and_a_move_after_a_stop_are_refused() -> None:
    with pytest.raises(StepRefusedError, match="not a node"):
        next_node(workflow(), "deploy", "pass")
    with pytest.raises(StepRefusedError, match="nothing follows"):
        next_node(workflow(), "stop", "pass")
