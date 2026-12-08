"""The real rc.7 contract and workflow load into the models with every field, pass every rule,
and a contract whose parts disagree is refused with each cause named."""

from typing import cast

import pytest
import yaml

from src.engine.lane.lane_rules import node_of
from src.engine.workflows.contract_rules import (
    ContractRefusedError,
    contract_refusals,
    parse_contract,
    parse_workflow,
)
from src.models.contract_models import (
    ArtifactLifecycleType,
    AuthorizationType,
    DispatchType,
    ForgeRequirementType,
    OnExhaustedType,
)
from tests.unit.engine.workflows.step_support import CONTRACT_TEXT, WORKFLOW_TEXT

pytestmark = [pytest.mark.req("REQ-22"), pytest.mark.req("REQ-32"), pytest.mark.req("REQ-123")]

type _Doc = dict[str, object]


def _doc(text: str) -> _Doc:
    return cast("_Doc", yaml.safe_load(text))


def _at(document: _Doc, *path: str) -> _Doc:
    for key in path:
        document = cast("_Doc", document[key])
    return document


def _refusals(contract: _Doc | None = None, workflow: _Doc | None = None) -> tuple[str, ...]:
    return contract_refusals(
        parse_contract(yaml.safe_dump(contract or _doc(CONTRACT_TEXT))),
        parse_workflow(yaml.safe_dump(workflow or _doc(WORKFLOW_TEXT))),
        "sdd-delivery/v3",
    )


def test_the_real_pin_loads_with_every_rc7_field_and_no_refusal() -> None:
    contract, workflow = parse_contract(CONTRACT_TEXT), parse_workflow(WORKFLOW_TEXT)
    assert contract_refusals(contract, workflow, "sdd-delivery/v3") == ()
    attestation = contract.records.attestation
    assert {"head", "facts-head", "stamp"} <= set(attestation.fields)
    assert contract.stamp.fields and contract.merge_gates["spec"].upstream == "prd"
    assert contract.close.drop_points["prd-gate"].node == "prd"
    assert contract.branches.work == "{kind}/{id}" and "integration" in contract.branches.roles
    assert contract.manifest.vocab.escalation_choice
    assert contract.github.reviewer_met_by.mandate and contract.github.reviewers["meta"]
    assert contract.decision_kinds["prd-escalation"].owner in contract.roles.core
    assert contract.artifacts["prd"].lifecycle is ArtifactLifecycleType.WALK_TIME
    readiness = workflow.nodes["run-readiness"]
    assert readiness.validator and readiness.loop is not None and readiness.loop.max_rounds >= 1
    assert readiness.dispatch is DispatchType.MANUAL
    assert isinstance(workflow.nodes["write-prd"].handoff_from, dict)
    action = workflow.nodes["prd-pr-action"]
    assert action.authorization is AuthorizationType.EXPLICIT
    assert action.forge is not None and action.forge.draft is False and action.forge.revise_labels
    gate = workflow.nodes["prd"].forge
    assert gate is not None and gate.sync_board is ForgeRequirementType.REQUIRED


def test_an_artifact_with_no_lifetime_does_not_load_and_a_paper_with_no_drop_is_named() -> None:
    contract = _doc(CONTRACT_TEXT)
    del _at(contract, "artifacts", "prd")["lifecycle"]
    with pytest.raises(ContractRefusedError, match="lifecycle"):
        parse_contract(yaml.safe_dump(contract))
    contract = _doc(CONTRACT_TEXT)
    del _at(contract, "artifacts", "question-log")["drop-at"]
    assert "walk-time artifact question-log has no drop-at" in _refusals(contract)


def test_a_numbered_artifact_with_no_limit_is_refused() -> None:
    contract = _doc(CONTRACT_TEXT)
    del _at(contract, "artifacts", "prd-candidate")["n-max"]
    assert "artifact prd-candidate is numbered ({n}) but has no n-max" in _refusals(contract)


def test_a_close_rule_that_drops_a_paper_elsewhere_or_at_no_step_is_refused() -> None:
    contract = _doc(CONTRACT_TEXT)
    drop = _at(contract, "close", "drop")
    drop["prd-gate"] = ["readiness-report", "superseded-prd"]
    drop["closure"] = ["prd", "finding", "question-log", "ghost"]
    drop["nowhere"] = []
    refusals = _refusals(contract)
    assert (
        "close drops question-log at closure, but the artifact says it is dropped at prd-gate"
        in refusals
    )
    assert "close drops ghost at closure, which is not an artifact" in refusals
    assert "close drops papers at nowhere, which no drop point carries out" in refusals


def test_a_drop_point_whose_step_or_outcome_is_not_in_the_workflow_is_refused() -> None:
    contract = _doc(CONTRACT_TEXT)
    points = _at(contract, "close", "drop_points")
    points["promote"] = {"node": "write-prd", "outcome": "adopted"}
    points["harvest"] = {"node": "harvester", "outcome": "pass"}
    refusals = _refusals(contract)
    assert "drop point promote names outcome adopted, which write-prd lacks" in refusals
    assert "drop point harvest is carried out by harvester, which is not a node" in refusals


def test_a_handoff_read_from_an_unknown_artifact_or_outcome_is_refused() -> None:
    workflow = _doc(WORKFLOW_TEXT)
    _at(workflow, "nodes", "run-readiness")["handoff_from"] = "verdict"
    _at(workflow, "nodes", "write-prd")["handoff_from"] = {"adopted": "prd"}
    refusals = _refusals(workflow=workflow)
    assert "node run-readiness reads its handoff from verdict, which is not an artifact" in refusals
    assert "node write-prd reads a handoff for adopted, which is not its outcome" in refusals


def test_a_node_that_asks_for_a_draft_pull_request_is_refused() -> None:
    workflow = _doc(WORKFLOW_TEXT)
    _at(workflow, "nodes", "prd-pr-action", "forge")["draft"] = True
    assert (
        "node prd-pr-action does not ask for a ready pull request (forge draft is not false)"
        in _refusals(workflow=workflow)
    )


_REQUIRED_PER_TYPE = {
    # node of the real fixture: every key its type always carries in rc.7
    "triage-item": ("dispatch", "forge", "lane", "profile"),
    "write-prd": ("dispatch", "forge", "lane", "profile", "validator", "handoff_from", "produces"),
    "outline": ("blocking", "class", "decider", "skill"),
    "prd": ("blocking", "class", "decider", "skill", "merge"),
    "prd-pr-action": ("authorization", "forge", "owner", "provider"),
    "stop": ("reason",),
}


@pytest.mark.parametrize(
    ("node", "key"), [(n, k) for n, keys in _REQUIRED_PER_TYPE.items() for k in keys]
)
def test_a_node_without_a_key_its_type_always_carries_is_refused_by_name(
    node: str, key: str
) -> None:
    workflow = _doc(WORKFLOW_TEXT)
    del _at(workflow, "nodes", node)[key]
    refusals = _refusals(workflow=workflow)
    assert any(f"node {node} has" in r and r.endswith(f" no {key}") for r in refusals), refusals


def test_a_merge_gate_node_must_agree_with_its_merge_gate() -> None:
    workflow = _doc(WORKFLOW_TEXT)
    _at(workflow, "nodes", "prd")["class"] = "design"
    assert "gate node prd has class design, but merge gate prd has intent" in _refusals(
        workflow=workflow
    )


def test_optional_roles_and_an_unknown_on_exhausted_do_not_load() -> None:
    contract = _doc(CONTRACT_TEXT)
    del _at(contract, "roles")["optional"]
    with pytest.raises(ContractRefusedError, match="optional"):
        parse_contract(yaml.safe_dump(contract))
    workflow = _doc(WORKFLOW_TEXT)
    _at(workflow, "nodes", "run-readiness", "loop")["on-exhausted"] = "retry-forever"
    with pytest.raises(ContractRefusedError, match="on-exhausted"):
        parse_workflow(yaml.safe_dump(workflow))


def test_a_name_the_contract_does_not_define_is_refused() -> None:
    contract = _doc(CONTRACT_TEXT)
    _at(contract, "decision_kinds", "shape")["owner"] = "oracle"
    _at(contract, "decision_kinds", "scope")["lane"] = "sales"
    _at(contract, "lanes", "pm")["judge"] = "write-novel"
    cast("list[str]", _at(contract, "lanes", "spec")["personas"]).append("wizard")
    _at(contract, "branches")["work"] = "{id}"
    workflow = _doc(WORKFLOW_TEXT)
    _at(workflow, "nodes", "prd-pr-action", "forge")["action"] = "open_draft_pr"
    refusals = _refusals(contract, workflow)
    assert "decision kind shape has owner oracle, which is not a role" in refusals
    assert "decision kind scope is in lane sales, which is not a lane" in refusals
    assert "lane pm has judge write-novel, which is not one of its skills" in refusals
    assert "lane spec has persona wizard, which is not a role" in refusals
    assert "node prd-pr-action asks forge for open_draft_pr, which is not a forge action" in (
        refusals
    )
    assert "work branches are {id}, not {kind}/{id}, which Mandate names" in refusals


def test_only_a_node_with_its_own_loop_has_a_round_cap() -> None:
    workflow = parse_workflow(WORKFLOW_TEXT)
    capped = {n for n in workflow.nodes if node_of(workflow, n).loop is not None}
    assert capped == {"run-readiness", "review-spec"}
    loop = node_of(workflow, "run-readiness").loop
    assert loop is not None and loop.on_exhausted is OnExhaustedType.ESCALATE
    # Every other edge (write-prd findings back to itself, for one) is bounded by visit_cap.
    assert node_of(workflow, "write-prd").loop is None
