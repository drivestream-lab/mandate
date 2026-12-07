"""A contract that needs a block Mandate cannot run, or is not the pinned one, is refused."""

from typing import cast

import pytest
import yaml

from src.engine.workflows.contract_rules import (
    ContractRefusedError,
    contract_refusals,
    parse_contract,
    parse_workflow,
)
from tests.unit.engine.workflows.step_support import CONTRACT_TEXT, WORKFLOW_TEXT

pytestmark = pytest.mark.req("REQ-23")

type _Doc = dict[str, object]


def _refusals(
    extra: str = "stop",
    upstream: str = "prd",
    pinned: str = "sdd-delivery/v3",
    prd_decider: str = "intent-decider",
    prd_upstream: str | None = None,
) -> tuple[str, ...]:
    contract = cast("_Doc", yaml.safe_load(CONTRACT_TEXT))
    contract["blocks"] = ["step", "gate", extra]
    gates = cast("dict[str, _Doc]", contract["merge_gates"])
    gates["spec"]["upstream"] = upstream
    gates["prd"]["decider"] = prd_decider
    if prd_upstream is not None:
        gates["prd"]["upstream"] = prd_upstream
    workflow = cast("_Doc", yaml.safe_load(WORKFLOW_TEXT))
    graph = cast("list[_Doc]", cast("dict[str, _Doc]", workflow["kinds"])["spike"]["graph"])
    graph.append({"block": "parallel", "body": [{"block": "swarm"}]})
    return contract_refusals(
        parse_contract(yaml.safe_dump(contract)), parse_workflow(yaml.safe_dump(workflow)), pinned
    )


def test_a_block_in_the_workflow_that_mandate_lacks_is_named() -> None:
    assert "the contract needs block swarm, which Mandate does not have" in _refusals()


def test_a_block_the_contract_declares_that_mandate_lacks_is_named() -> None:
    assert "the contract needs block saga, which Mandate does not have" in _refusals(extra="saga")


def test_a_contract_for_another_pin_is_refused_with_both_names() -> None:
    assert "the contract at the pinned ref is sdd-delivery/v3, not sdd-delivery/v2" in _refusals(
        pinned="sdd-delivery/v2"
    )


def test_a_gate_with_an_upstream_that_is_not_a_gate_is_refused() -> None:
    assert "merge gate spec has upstream nowhere, which is not a gate" in _refusals(
        upstream="nowhere"
    )


def test_a_contract_missing_a_required_field_does_not_load() -> None:
    with pytest.raises(ContractRefusedError, match="does not load"):
        parse_contract("id: sdd-delivery\n")


def test_a_gate_whose_decider_is_not_a_decider_of_the_contract_is_refused() -> None:
    assert "merge gate prd has decider code-reviewer, which is not a decider" in _refusals(
        prd_decider="code-reviewer"
    )


def test_gates_that_follow_each_other_in_a_cycle_are_refused() -> None:
    assert "merge gates follow each other in a cycle: prd -> spec -> prd" in _refusals(
        prd_upstream="spec"
    )


def test_a_sound_contract_has_no_other_refusal() -> None:
    assert not [c for c in _refusals() if "decider" in c or "cycle" in c]
