"""Version pin per item, artifact presence and schema, and the lead's stop."""

import pytest
from pydantic import ValidationError

from src.engine.workflows.contract_rules import contract_refusals
from src.engine.workflows.step_rules import (
    StepRefusedError,
    artifact_path,
    check_produced,
    require_same_pin,
    require_stoppable,
)
from src.models.step_models import PullRequestRef, StopOrder, WorkItemPin
from tests.unit.engine.workflows.step_support import (
    WORKFLOW_TEXT,
    contract,
    contract_with_pull_request_artifacts,
    workflow,
)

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
    broken = WORKFLOW_TEXT.replace(
        "pass: prd, failed: stop", "pass: nowhere, failed: stop"
    ).replace("produces: [outline]", "produces: [plan]")

    refusals = contract_refusals(contract(), workflow(broken), "sdd-delivery/v3")

    assert "node write-outline outcome pass leads to nowhere, which is not a node" in refusals
    assert "node write-outline produces plan, which the contract does not define" in refusals


def test_a_pin_commit_must_be_forty_lowercase_hex_characters() -> None:
    with pytest.raises(ValidationError):
        WorkItemPin(tag="v3", commit="Z" * 40)
    with pytest.raises(ValidationError):
        WorkItemPin(tag="v3", commit="A" * 40)


def test_a_stop_without_a_reason_is_refused_when_loaded() -> None:
    broken = WORKFLOW_TEXT.replace("stop: {type: stop, reason: recorded}", "stop: {type: stop}")

    assert "stop node stop has no reason" in contract_refusals(
        contract(), workflow(broken), "sdd-delivery/v3"
    )


@pytest.mark.parametrize(
    "item_id", ["../x", "a/b", "a\\b", "..", "a..b", "", "a\nb", " a", ".hidden"]
)
def test_an_item_id_that_could_leave_its_folder_is_refused(item_id: str) -> None:
    with pytest.raises(StepRefusedError, match="not a usable work item id"):
        artifact_path(contract(), "prd", item_id)
    with pytest.raises(StepRefusedError, match="not a usable work item id"):
        check_produced(workflow(), contract(), "write-prd", item_id, [])


def test_a_pull_request_artifact_needs_a_pull_request_for_this_item_and_step() -> None:
    node, item = "build", "INIT-7"
    wf = workflow(
        WORKFLOW_TEXT.replace(
            "  stop: {type: stop, reason: recorded}",
            "  build:\n    type: skill\n    produces: [code-change, decision]\n"
            "    outcomes: {pass: stop}\n  stop: {type: stop, reason: recorded}",
        )
    )
    ct = contract_with_pull_request_artifacts()
    mine = PullRequestRef(item_id=item, node=node, repo="o/r", number=3)
    other_item = PullRequestRef(item_id="INIT-8", node=node, repo="o/r", number=3)
    other_step = PullRequestRef(item_id=item, node="write-prd", repo="o/r", number=3)

    literal = check_produced(wf, ct, node, item, ["pull-request"])
    wrong = check_produced(wf, ct, node, item, [], pull_requests=[other_item, other_step])
    found = check_produced(wf, ct, node, item, [], pull_requests=[mine])
    decided = check_produced(wf, ct, node, item, [], pull_requests=[mine], decision_recorded=True)

    assert literal.missing == ("code-change", "decision")
    assert wrong.missing == ("code-change", "decision")
    assert found.missing == ("decision",)
    assert decided.missing == ()


def test_a_verify_bundle_or_deployment_is_refused_until_w3() -> None:
    ct = contract_with_pull_request_artifacts()
    wf = workflow(
        WORKFLOW_TEXT.replace(
            "  stop: {type: stop, reason: recorded}",
            "  ship:\n    type: skill\n    produces: [evidence]\n"
            "    outcomes: {pass: stop}\n  stop: {type: stop, reason: recorded}",
        )
    )

    with pytest.raises(StepRefusedError, match="non-file artifact not supported until W3"):
        check_produced(wf, ct, "ship", "INIT-7", [])
