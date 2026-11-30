"""A contract that needs a block Mandate cannot run, or is not the pinned one, is refused."""

import pytest

from src.engine.workflows.contract_rules import (
    ContractRefusedError,
    contract_refusals,
    parse_contract,
    parse_workflow,
)

pytestmark = pytest.mark.req("REQ-23")

_CONTRACT = """
id: sdd-delivery
version: 3
workflow: workflow.yaml
blocks: [step, gate, {extra}]
roles:
  core: [product-manager]
  deciders: [intent-decider, design-decider]
kinds: [initiative]
attributes: [docs]
merge_gates:
  prd: {{class: intent, merge: meta-into-develop, decider: {prd_decider}{prd_upstream}}}
  spec: {{class: design, merge: service-into-develop, decider: design-decider, upstream: {upstream}}}
artifacts:
  prd: {{role: meta, path: "docs/prd/{{id}}.md"}}
derived_labels: {{gates: [approved], kind_prefix: kind/, attr_prefix: attr/, hold: hold}}
records:
  attestation:
    location: approve-review-body
    format: yaml
    top-level-key: attestation
    extra-keys: closed
    fields: [gate]
    digest: {{algorithm: sha256, encoding: hex}}
stamp: {{fields: [skill]}}
"""
_WORKFLOW = """
id: sdd-delivery
contract: sdd-delivery/v3
entrypoints: {meta-pm: write-prd}
nodes:
  write-prd:
    type: skill
    produces: [prd]
    outcomes: {pass: stop}
  stop: {type: stop, reason: recorded}
kinds:
  initiative:
    graph:
      - {block: step}
      - block: parallel
        body:
          - {block: swarm}
"""


def _refusals(
    extra: str = "stop",
    upstream: str = "prd",
    pinned: str = "sdd-delivery/v3",
    prd_decider: str = "intent-decider",
    prd_upstream: str = "",
) -> tuple[str, ...]:
    contract = parse_contract(
        _CONTRACT.format(
            extra=extra, upstream=upstream, prd_decider=prd_decider, prd_upstream=prd_upstream
        )
    )
    return contract_refusals(contract, parse_workflow(_WORKFLOW), pinned)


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
        prd_upstream=", upstream: spec"
    )


def test_a_sound_contract_has_no_other_refusal() -> None:
    assert not [c for c in _refusals() if "decider" in c or "cycle" in c]
