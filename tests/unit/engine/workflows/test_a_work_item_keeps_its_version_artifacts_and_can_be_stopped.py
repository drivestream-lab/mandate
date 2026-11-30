"""Version pin per item, artifact presence and schema, and the lead's stop."""

import pytest
from pydantic import ValidationError

from src.engine.workflows.step_rules import (
    StepRefusedError,
    artifact_path,
    check_produced,
    require_same_pin,
    require_stoppable,
)
from src.models.step_models import StopOrder, WorkItemPin
from tests.unit.engine.workflows.step_support import contract, workflow

pytestmark = [pytest.mark.req("REQ-22"), pytest.mark.req("REQ-26")]

_COMMIT = "39ed681b59c6a0570f72429668add69f303e8f31"


def test_an_item_finishes_on_the_tag_and_commit_it_started_on() -> None:
    started = WorkItemPin(tag="v3.0.0-rc.1", commit=_COMMIT)

    require_same_pin(started, WorkItemPin(tag="v3.0.0-rc.1", commit=_COMMIT))
    with pytest.raises(StepRefusedError, match="started on v3.0.0-rc.1"):
        require_same_pin(started, WorkItemPin(tag="v3.0.0-rc.1", commit="a" * 40))
    with pytest.raises(StepRefusedError, match="not v3.0.1"):
        require_same_pin(started, WorkItemPin(tag="v3.0.1", commit=_COMMIT))


def test_an_artifact_is_expected_at_the_contracts_path_for_the_item() -> None:
    assert artifact_path(contract(), "prd", "INIT-7") == "docs/prd/INIT-7.md"
    with pytest.raises(StepRefusedError, match="does not define the artifact"):
        artifact_path(contract(), "plan", "INIT-7")


def test_output_that_is_absent_or_fails_its_schema_counts_as_missing() -> None:
    present = check_produced(workflow(), contract(), "write-prd", "INIT-7", ["docs/prd/INIT-7.md"])
    absent = check_produced(workflow(), contract(), "write-prd", "INIT-7", [])
    invalid = check_produced(
        workflow(),
        contract(),
        "write-prd",
        "INIT-7",
        ["docs/prd/INIT-7.md"],
        ["docs/prd/INIT-7.md"],
    )

    assert present.missing == ()
    assert absent.missing == ("prd",)
    assert invalid.missing == ("prd",)


def test_a_step_that_produces_nothing_has_nothing_missing() -> None:
    assert check_produced(workflow(), contract(), "pr-action", "INIT-7", []).missing == ()


def test_a_stop_needs_a_reason_and_a_finished_item_cannot_be_stopped_again() -> None:
    with pytest.raises(ValidationError):
        StopOrder(reason="   ")
    order = StopOrder(reason="scope withdrawn")

    assert require_stoppable(False, order).reason == "scope withdrawn"
    with pytest.raises(StepRefusedError, match="already finished or stopped"):
        require_stoppable(True, order)


def test_a_workflow_with_a_dangling_outcome_or_unknown_artifact_is_refused_when_loaded() -> None:
    from src.engine.workflows.contract_rules import contract_refusals
    from tests.unit.engine.workflows.step_support import WORKFLOW_TEXT

    broken = WORKFLOW_TEXT.replace(
        "pass: prd, failed: stop", "pass: nowhere, failed: stop"
    ).replace("produces: [outline]", "produces: [plan]")

    refusals = contract_refusals(contract(), workflow(broken), "sdd-delivery/v3")

    assert "node write-outline outcome pass leads to nowhere, which is not a node" in refusals
    assert "node write-outline produces plan, which the contract does not define" in refusals
